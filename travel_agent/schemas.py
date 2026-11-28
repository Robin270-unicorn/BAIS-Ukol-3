"""Reusable JSON schemas for machine-readable outputs."""
from .validation import obj, TEXT, MONEY

ACTIVITY = obj({'time':TEXT,'id':TEXT,'name':TEXT,'interest':TEXT,'indoor':{'type':'boolean'},
                'price_eur':MONEY,'duration_hours':{'type':'integer','minimum':1}})
MEALS = obj({'dietary':TEXT,'daily_eur':MONEY,'description':TEXT})
DAY = obj({'date':TEXT,'weather':TEXT,'activities':{'type':'array','items':ACTIVITY},
           'free_time':TEXT,'meals':MEALS,'local_transport_eur':MONEY,'day_total_eur':MONEY})
PLAN_SCHEMA = obj({
    'destination':TEXT,'origin':TEXT,'start_date':TEXT,'end_date':TEXT,
    'travelers':{'type':'integer','const':1},'currency':{'type':'string','const':'EUR'},
    'simulated':{'type':'boolean','const':True},
    'preferences':obj({'pace':TEXT,'interests':{'type':'array','items':TEXT},'dietary':TEXT}),
    'flight':obj({'id':TEXT,'name':TEXT,'return_price_eur':MONEY}),
    'hotel':obj({'id':TEXT,'name':TEXT,'nightly_eur':MONEY,'nights':{'type':'integer','minimum':1}}),
    'days':{'type':'array','items':DAY,'minItems':2,'maxItems':7},
    'budget':obj({'limit_eur':MONEY,'breakdown':obj({key:MONEY for key in [
        'round_trip_flight_eur','lodging_eur','food_eur','local_transport_eur','activities_eur','reserve_eur']}),
        'total_eur':MONEY,'remaining_eur':MONEY,'within_budget':{'type':'boolean','const':True}}),
    'skipped_activities':{'type':'array','items':obj({'id':TEXT,'reason':TEXT})},
    'assumptions':{'type':'array','items':TEXT,'minItems':1},
})
RESULT_SCHEMA = {'oneOf':[
    obj({'status':{'type':'string','const':'success'},'steps':{'type':'integer','minimum':1},'itinerary':PLAN_SCHEMA}),
    obj({'status':{'type':'string','const':'needs_clarification'},'question':TEXT,
         'code':TEXT,'steps':{'type':'integer','minimum':1}},required=['status','question']),
    obj({'status':{'type':'string','const':'error'},'code':TEXT,'message':TEXT}),
]}

